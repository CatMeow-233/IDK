#ifndef W_H
#define W_H
#define W_MOST(a, b) ({ __typeof__(a) first = (a); __typeof__(b) second = (b); first > second ? first : second; })
int w_character(unsigned at);
#endif
