#include "w.h"
int w_find(int n)
{
    int steps = 0;
    for (int i = 0; i < n; i++) {
        steps++;
    }
    return steps;
}
void w_publish(int *ready, int value)
{
    *ready = value;
    w_barrier();
}
void w_unlock(_Bool *lock)
{
    __atomic_clear(lock, __ATOMIC_RELEASE);
}
