#include "w.h"
void w_set(struct w_lanes *lanes, int at, int32_t value) { lanes->lane[at] = value; }
int64_t w_guard(const struct w_lanes *lanes) { return lanes->guard; }
