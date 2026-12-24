#pragma once
#include <Arduino.h>
#include <atomic>
#include "LinkTarget.h"

enum Operation { WifiSurvey, WifiList, WifiCheck, WifiPath, FixedCsi, BleSurvey, BleDetails, BleRaw, BleExt, Csi, Gatt, Energy, Watch, Wpan, BleTrend, Activity, SensorStart, SensorStop, SensorBurst, StreamIQ, IQ };
struct Job { int id; Operation operation; char tag[13]; bool fixture; unsigned mhz, rate, count, duration; LinkTarget target; };
extern QueueHandle_t jobs;
extern SemaphoreHandle_t output;
extern std::atomic<int> active, cancelled, ringJob, freezeJob;
void writeFrame(int id, const char *type, const char *fields);
void emit(int id, const char *type, const char *fields);
void worker(void *);
const char *energySurvey(int id, bool watch);
const char *wpanSurvey(int id);
const char *activitySurvey(int id);
void beginLegacy();
void recordLegacy(const uint8_t *addr, uint8_t event, const uint8_t *data, uint8_t len, int rssi);
bool legacyResults(const Job &job, uint32_t &dropped);
bool setDemoAdvertising(bool enable);
bool deviceTag(const uint8_t *address, char *tag);
void hexBytes(char *dst, const uint8_t *src, int length);
const char *extendedScan(const Job &job, uint32_t &dropped);
const char *fixedCsi(const Job &job);
const char *csiSurvey(int id);
bool resolvePeer(const char *tag, uint8_t *addr, uint8_t &type);
const char *gattRead(const Job &job);
void installGapHandler();
int gatewayEcho(int id);
const char *checkLink(const Job &job);

const char *iqStream(const Job &job);
const char *iqBurst(const Job &job);
