#include "w.h"
int main(void) { struct w_lanes lanes = {.guard = 1}; w_set(&lanes, 1, 7); return w_guard(&lanes) == 1 ? 0 : 1; }
