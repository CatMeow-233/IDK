#ifndef DEVICE_H
#define DEVICE_H
#define FIRMWARE_CALL __attribute__((ms_abi))
int FIRMWARE_CALL raise_level(int value);
int FIRMWARE_CALL lower_level(int value);
int dimmed(unsigned char level, short percent);
#endif
