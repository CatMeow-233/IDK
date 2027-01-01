#ifndef W_H
#define W_H
static inline void w_barrier(void) { __atomic_thread_fence(__ATOMIC_RELEASE); }
int w_find(int n);
void w_publish(int *ready, int value);
void w_unlock(_Bool *lock);
#endif
