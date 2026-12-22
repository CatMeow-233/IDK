#include "cbmc_fx.h"

int device_status(void);

size_t count_zeros(const int *a, size_t n)
{
    size_t zeros = 0;
    int status;
    do {
        status = device_status();
    } while (status == 0);
    for (size_t i = 0; i < n; i++) {
        if (a[i] == 0) {
            zeros++;
        }
    }
    return zeros;
}
