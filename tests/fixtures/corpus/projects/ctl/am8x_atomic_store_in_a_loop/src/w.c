#include "w.h"
int w_find(int n)
{
    int flag = 0;
    for (int i = 0; i < n; i++) {
        __atomic_store_n(&flag, i & 1, __ATOMIC_SEQ_CST);
    }
    return flag > 1;
}
