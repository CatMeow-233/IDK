#ifndef W_H
#define W_H
#include <stddef.h>
enum { W_CARDS = 2 };
struct w_card { char title[8]; char owner[8]; };
int w_number(struct w_card *cards, int at, int number);
#endif
