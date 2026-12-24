#ifndef W_H
#define W_H
typedef enum __attribute__((packed)) { P_EMPTY, P_RESERVE = 10, P_FULL = 100, P_SENSOR_FAULT = 200 } p_level;
int p_shown(p_level level);
#endif
