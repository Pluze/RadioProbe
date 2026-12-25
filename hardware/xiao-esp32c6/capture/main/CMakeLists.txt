idf_component_register(SRCS "Recovery.cpp" "../RadioTrial/Receiver.cpp" INCLUDE_DIRS ".." REQUIRES esp_wifi app_update esp_system esp_partition hal log)
