#include "w.h"
int main(void)
{
    const int readings[3] = {4, 9, 2};
    struct w_log log = {readings, 3}, empty = {readings, 0};
    return w_peak(&log, 0) == 9 && w_peak(&log, 1) == 9 && w_peak(&empty, 2) == -1 ? 0 : 1;
}
