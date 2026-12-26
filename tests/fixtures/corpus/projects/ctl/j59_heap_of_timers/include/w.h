#ifndef W_H
#define W_H
#include <stddef.h>
struct w_timer { unsigned due; };
struct w_timer *w_first(struct w_timer *timers);
#endif
