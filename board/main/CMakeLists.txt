idf_component_register(SRCS "main.c" "session.c" "../../control/motion.c" INCLUDE_DIRS "../../control"
    PRIV_REQUIRES esp_driver_usb_serial_jtag esp_driver_gpio esp_driver_gptimer esp_timer esp_wifi esp_event esp_netif nvs_flash lwip esp_hw_support)
