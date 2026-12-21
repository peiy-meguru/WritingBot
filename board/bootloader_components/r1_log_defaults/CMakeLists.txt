idf_component_register()
# Some local SDK distributions omit Kconfig.log. Keep a complete SDK authoritative.
if(NOT EXISTS "${IDF_PATH}/components/bootloader/Kconfig.log")
    message(WARNING "Missing bootloader/Kconfig.log: R1 bootloader uses text logging, level INFO")
    idf_build_set_property(COMPILE_DEFINITIONS "CONFIG_BOOTLOADER_LOG_LEVEL=3" APPEND)
    idf_build_set_property(COMPILE_DEFINITIONS "CONFIG_BOOTLOADER_LOG_VERSION=1" APPEND)
    idf_build_set_property(COMPILE_DEFINITIONS "CONFIG_BOOTLOADER_LOG_MODE_TEXT_EN=1" APPEND)
endif()
