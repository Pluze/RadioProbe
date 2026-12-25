idf_component_register(SRCS "Recovery.cpp" "../RadioTrial/Receiver.cpp" INCLUDE_DIRS ".." REQUIRES esp_wifi app_update esp_system esp_partition hal log)

# Link the otherwise unreachable RF adapter and kernel for a realistic footprint.
# This never enables runtime SRAM handoff.
if(RP_MEASURE_RECEIVER)
    target_sources(${COMPONENT_LIB} PRIVATE "../kernel.cpp")
    target_link_libraries(${COMPONENT_LIB} INTERFACE "-u rp_receiver" "-u accept_window")
endif()

if(RP_TAKEOVER)
    if(NOT RP_MEASURE_RECEIVER)
        message(FATAL_ERROR "Takeover requires the measured kernel")
    endif()
    target_compile_definitions(${COMPONENT_LIB} PRIVATE RP_TAKEOVER=1)
    set(RP_TRIAL_MHZ "2115" CACHE STRING "Receive-only trial center in MHz")
    if(NOT RP_TRIAL_MHZ MATCHES "^[0-9][0-9][0-9][0-9]$")
        message(FATAL_ERROR "Expected a four-digit RF center in MHz")
    endif()
    target_compile_definitions(${COMPONENT_LIB} PRIVATE RP_TRIAL_MHZ=${RP_TRIAL_MHZ})
    target_sources(${COMPONENT_LIB} PRIVATE "Shot.cpp")
    target_compile_options(${COMPONENT_LIB} PRIVATE -fstack-usage -fno-stack-protector)
endif()
