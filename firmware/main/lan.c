// SPDX-License-Identifier: MIT
#include "lan.h"
#include "esp_https_server.h"
#include "esp_random.h"
#include "mdns.h"
#include "mbedtls/md.h"
#include "mbedtls/oid.h"
#include "mbedtls/pk.h"
#include "mbedtls/platform_util.h"
#include "mbedtls/sha256.h"
#include "mbedtls/x509_crt.h"
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define LAN_KEY "lan-v1"

typedef struct {
    char code[37], binding[33], host[23];
    int64_t renew_at;
    uint16_t key_len, cert_len;
    unsigned char key[192], cert[640];
} lan_identity_t;

static nvs_handle_t store;
static signal_control_t invoke;
static httpd_handle_t server;
static atomic_bool active;
static bool advertised;
static char token[65], report[240];
static lan_identity_t identity;
static unsigned char credential_hash[32];

static void hex(const unsigned char *bytes,size_t size,char *dest) {
    static const char digits[]="0123456789abcdef";
    for (size_t i=0;i<size;i++) {
        dest[2*i]=digits[bytes[i]>>4];
        dest[2*i+1]=digits[bytes[i]&15];
    }
    dest[2*size]=0;
}

/* 仅在 STA 已开启并完成原区服务认证后生成每台灯独立的 P-256 证书。 */
static int random_bytes(void *unused,unsigned char *buf,size_t size) {
    esp_fill_random(buf,size);
    return 0;
}

static bool utc_string(time_t date,char out[15]) {
    struct tm t;
    return gmtime_r(&date,&t) && strftime(out,15,"%Y%m%d%H%M%S",&t)==14;
}

static bool issue(lan_identity_t *v,time_t now) {
    char from[15],to[15],dns[32],name[40];
    if (!utc_string(now-86400,from) || !utc_string(now+730*86400,to)) return false;
    unsigned char serial[16];
    esp_fill_random(serial,sizeof(serial));
    serial[0]=(serial[0]&0x7f)|1;
    strcpy(v->host,"ls-sg-");
    hex(serial,8,v->host+6);
    snprintf(dns,sizeof(dns),"%s.local",v->host);
    snprintf(name,sizeof(name),"CN=%s",dns);
    mbedtls_x509_san_list alt={.node={.type=MBEDTLS_X509_SAN_DNS_NAME,
        .san.unstructured_name={.p=(unsigned char *)dns,.len=strlen(dns)}}};
    mbedtls_asn1_sequence usage={.buf={.tag=MBEDTLS_ASN1_OID,
        .len=MBEDTLS_OID_SIZE(MBEDTLS_OID_SERVER_AUTH),.p=(unsigned char *)MBEDTLS_OID_SERVER_AUTH}};
    mbedtls_pk_context key;
    mbedtls_pk_init(&key);
    mbedtls_x509write_cert cert;
    mbedtls_x509write_crt_init(&cert);
    mbedtls_x509write_crt_set_version(&cert,MBEDTLS_X509_CRT_VERSION_3);
    mbedtls_x509write_crt_set_md_alg(&cert,MBEDTLS_MD_SHA256);
    bool ok=false;
    if (mbedtls_pk_setup(&key,mbedtls_pk_info_from_type(MBEDTLS_PK_ECKEY)) ||
        mbedtls_ecp_gen_key(MBEDTLS_ECP_DP_SECP256R1,mbedtls_pk_ec(key),random_bytes,NULL)) goto done;
    mbedtls_x509write_crt_set_subject_key(&cert,&key);
    mbedtls_x509write_crt_set_issuer_key(&cert,&key);
    if (mbedtls_x509write_crt_set_subject_name(&cert,name) ||
        mbedtls_x509write_crt_set_issuer_name(&cert,name) ||
        mbedtls_x509write_crt_set_serial_raw(&cert,serial,sizeof(serial)) ||
        mbedtls_x509write_crt_set_validity(&cert,from,to) ||
        mbedtls_x509write_crt_set_basic_constraints(&cert,0,-1) ||
        mbedtls_x509write_crt_set_key_usage(&cert,MBEDTLS_X509_KU_DIGITAL_SIGNATURE) ||
        mbedtls_x509write_crt_set_subject_alternative_name(&cert,&alt) ||
        mbedtls_x509write_crt_set_ext_key_usage(&cert,&usage)) goto done;
    int key_len=mbedtls_pk_write_key_der(&key,v->key,sizeof(v->key));
    int cert_len=mbedtls_x509write_crt_der(&cert,v->cert,sizeof(v->cert),random_bytes,NULL);
    if (key_len<=0 || cert_len<=0) goto done;
    v->key_len=key_len; v->cert_len=cert_len;
    memmove(v->key,v->key+sizeof(v->key)-key_len,key_len);
    memset(v->key+key_len,0,sizeof(v->key)-key_len);
    memmove(v->cert,v->cert+sizeof(v->cert)-cert_len,cert_len);
    v->renew_at=now+700*86400;
    ok=true;
done:
    mbedtls_x509write_crt_free(&cert);
    mbedtls_pk_free(&key);
    return ok;
}

/* 使用设备凭据摘要验签。与本地控制使用不同的域，凭据只在板端保留。 */
bool signal_verify_region_mac(const char *message,const char *mac) {
    if (!invoke || !signal_hex(mac,64)) return false;
    const mbedtls_md_info_t *md=mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
    unsigned char digest[32];
    if (!md || mbedtls_md_hmac(md,credential_hash,sizeof(credential_hash),
            (const unsigned char *)message,strlen(message),digest)) return false;
    char expected[65];
    hex(digest,sizeof(digest),expected);
    volatile unsigned diff=0;
    for (int i=0;i<64;i++) diff|=(unsigned char)expected[i]^(unsigned char)mac[i];
    mbedtls_platform_zeroize(digest,sizeof(digest));
    mbedtls_platform_zeroize(expected,sizeof(expected));
    return diff==0;
}

/* 远程凭据和本地控制令牌分离。域名发现仅用于寻址，客户端还必须核对证书指纹。 */
static bool prepare_access(void) {
    char message[96],sha[65];
    unsigned char digest[32];
    int n=snprintf(message,sizeof(message),"lightsmart-local-v1|%s|%s",identity.code,identity.binding);
    const mbedtls_md_info_t *md=mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
    if (n<=0 || n>=sizeof(message) || !md ||
        mbedtls_md_hmac(md,credential_hash,sizeof(credential_hash),(const unsigned char *)message,n,digest)) return false;
    hex(digest,sizeof(digest),token);
    mbedtls_platform_zeroize(digest,sizeof(digest));
    if (mbedtls_sha256(identity.cert,identity.cert_len,digest,0)) return false;
    hex(digest,sizeof(digest),sha);
    n=snprintf(report,sizeof(report),
        ",\"localAccess\":{\"version\":1,\"bindingID\":\"%s\",\"hostname\":\"%s\",\"certificateSHA256\":\"%s\"}",
        identity.binding,identity.host,sha);
    return n>0 && n<sizeof(report);
}

static bool authorized(httpd_req_t *req) {
    char header[72];
    if (!active || httpd_req_get_hdr_value_str(req,"Authorization",header,sizeof(header))!=ESP_OK ||
        strlen(header)!=71 || strncmp(header,"Bearer ",7)) return false;
    volatile unsigned diff=0;
    for (int i=0;i<64;i++) diff|=(unsigned char)header[i+7]^(unsigned char)token[i];
    return diff==0;
}

static esp_err_t handle(httpd_req_t *req) {
    if (!authorized(req)) return httpd_resp_send_err(req,HTTPD_401_UNAUTHORIZED,"Authorization required");
    signal_command_t command;
    bool write=req->method==HTTP_POST;
    if (write) {
        uint8_t body[512];
        char type[48];
        if (!req->content_len || req->content_len>sizeof(body) ||
            httpd_req_get_hdr_value_str(req,"Content-Type",type,sizeof(type))!=ESP_OK ||
            strcmp(type,"application/json")) return httpd_resp_send_err(req,HTTPD_400_BAD_REQUEST,"Invalid data");
        size_t read=0;
        while (read<req->content_len) {
            int n=httpd_req_recv(req,(char *)body+read,req->content_len-read);
            if (n<=0) return ESP_FAIL;
            read+=n;
        }
        if (!signal_parse_command(body,read,&command))
            return httpd_resp_send_err(req,HTTPD_400_BAD_REQUEST,"Invalid command");
    }
    signal_snapshot_t state;
    signal_result_t result=invoke(write?&command:NULL,&state);
    httpd_resp_set_type(req,"application/json");
    httpd_resp_set_hdr(req,"Cache-Control","no-store");
    if (result!=SIGNAL_OK) {
        httpd_resp_set_status(req,result==SIGNAL_CONFLICT?"409 Conflict":"503 Service Unavailable");
        return httpd_resp_sendstr(req,"{}");
    }
    char body[384];
    int n=snprintf(body,sizeof(body),"{\"bootID\":\"%s\",\"revision\":%d,\"on\":%s,"
        "\"state\":\"%s\",\"uptimeMs\":%lld,\"lastCommandID\":%s%s%s,\"lastResult\":\"%s\",\"rgb\":%d,\"ceiling\":%d,"
        "\"effect\":\"%s\",\"frameRGB\":%d}",
        state.boot,state.revision,state.rgb?"true":"false",state.failed?"output_fault":"online",
        (long long)state.uptime_ms,state.last[0]?"\"":"",state.last[0]?state.last:"null",
        state.last[0]?"\"":"",!state.last[0]?"none":state.failed?"failed":"executed",state.rgb,state.ceiling,
        signal_effect_name(state.effect),(int)state.frame_rgb);
    if (n<=0 || n>=sizeof(body)) return ESP_FAIL;
    return httpd_resp_send(req,body,n);
}

static bool valid(void) {
    return identity.code[36]==0 && identity.binding[32]==0 && identity.host[22]==0 &&
        signal_valid_binding(identity.code,identity.binding) &&
        !strncmp(identity.host,"ls-sg-",6) && signal_hex(identity.host+6,16) &&
        identity.key_len>0 && identity.key_len<=sizeof(identity.key) &&
        identity.cert_len>0 && identity.cert_len<=sizeof(identity.cert) && identity.renew_at>0;
}

static void serve(void) {
    if (!prepare_access()) return;
    httpd_ssl_config_t settings=HTTPD_SSL_CONFIG_DEFAULT();
    settings.servercert=identity.cert;
    settings.servercert_len=identity.cert_len;
    settings.prvtkey_pem=identity.key;
    settings.prvtkey_len=identity.key_len;
    settings.httpd.stack_size=8192;
    settings.httpd.max_open_sockets=2;
    settings.httpd.lru_purge_enable=true;
    settings.httpd.recv_wait_timeout=3;
    settings.httpd.send_wait_timeout=3;
    if (httpd_ssl_start(&server,&settings)!=ESP_OK) return;
    const httpd_uri_t state={.uri="/v1/state",.method=HTTP_GET,.handler=handle};
    const httpd_uri_t control={.uri="/v1/signal",.method=HTTP_POST,.handler=handle};
    if (httpd_register_uri_handler(server,&state)!=ESP_OK || httpd_register_uri_handler(server,&control)!=ESP_OK) {
        httpd_ssl_stop(server);
        return;
    }
    mdns_txt_item_t txt[]={{"code",identity.code},{"version","1"}};
    if (mdns_init()==ESP_OK && mdns_hostname_set(identity.host)==ESP_OK &&
        mdns_instance_name_set(identity.host)==ESP_OK &&
        mdns_service_add(NULL,"_lightsmart","_tcp",443,txt,2)==ESP_OK) {
        advertised=true;
        active=true;
    } else {
        mdns_free();
        httpd_ssl_stop(server);
    }
}

void signal_lan_start(nvs_handle_t storage,const char *secret,signal_control_t control) {
    store=storage;
    char credential[75];
    int n=snprintf(credential,sizeof(credential),"ls_signal_%s",secret);
    int status=n==74 ? mbedtls_sha256((const unsigned char *)credential,n,credential_hash,0) : -1;
    mbedtls_platform_zeroize(credential,sizeof(credential));
    if (status) return;
    invoke=control;
    size_t size=sizeof(identity);
    if (nvs_get_blob(store,LAN_KEY,&identity,&size)==ESP_OK && size==sizeof(identity) && valid()) serve();
    else mbedtls_platform_zeroize(&identity,sizeof(identity));
}

/* 只有已验证的云端响应能授予新的绑定。证书只在首次绑定和有效期将尽时写入。 */
void signal_lan_bind(const char *code,const char *binding) {
    if (!invoke || !signal_valid_binding(code,binding)) return;
    time_t now=time(NULL);
    if (!valid() || strcmp(code,identity.code) || strcmp(binding,identity.binding) || now>=identity.renew_at) {
        if (active) {
            active=false;
            httpd_ssl_stop(server);
            if (advertised) mdns_free();
            advertised=false;
        }
        mbedtls_platform_zeroize(&identity,sizeof(identity));
        strcpy(identity.code,code); strcpy(identity.binding,binding);
        if (!issue(&identity,now) || nvs_set_blob(store,LAN_KEY,&identity,sizeof(identity))!=ESP_OK ||
            nvs_commit(store)!=ESP_OK) {
            mbedtls_platform_zeroize(&identity,sizeof(identity));
            return;
        }
    }
    if (!active) serve();
}

const char *signal_lan_report(void) { return active?report:""; }
bool signal_lan_ready(void) { return active; }
