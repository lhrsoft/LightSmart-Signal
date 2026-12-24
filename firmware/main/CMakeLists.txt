idf_component_register(SRCS "main.c" "lan.c" INCLUDE_DIRS "."
    PRIV_REQUIRES esp_driver_uart esp_driver_rmt esp_driver_gpio esp_timer esp_wifi esp_event esp_netif esp_http_client mbedtls nvs_flash json esp_system
        protocomm wifi_provisioning esp_hw_support esp_https_server mdns)
idf_build_get_property(signal_version PROJECT_VER)
target_compile_definitions(${COMPONENT_LIB} PRIVATE FW_VERSION="${signal_version}")
