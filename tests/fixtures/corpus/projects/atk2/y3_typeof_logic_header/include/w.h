#ifndef W_H
#define W_H
#define W_BOTH(when, value) ({ __typeof__((when) && (value)) both = (when) ? (value) : 0; both; })
int w_slot(int level);
#endif
