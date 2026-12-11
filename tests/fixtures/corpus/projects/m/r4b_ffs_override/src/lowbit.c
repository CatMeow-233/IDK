#include "lowbit.h"

int low_bit(int v)
{
    for (int i = 0; i < 31; i++) {
        if (v & (1 << i)) {
            return i + 1;
        }
    }
    return 0;
}

int ffs(int v)
{
    for (int i = 0; i < 31; i++) {
        if (v & (1 << i)) {
            return i + 1;
        }
    }
    return 0;
}
