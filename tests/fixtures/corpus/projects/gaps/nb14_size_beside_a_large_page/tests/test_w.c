#include "w.h"
int main(void)
{
    const uint8_t bytes[3] = {1, 2, 3};
    uint32_t low = 0;
    if (w_store(0, &low) != 1 || low != 0 || w_sum(bytes, 3) != 6) return 1;
    return w_store(4096, &low) != 4096 || low != 4096;
}
