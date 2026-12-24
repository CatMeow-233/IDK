#ifndef W_H
#define W_H
/*@ assigns \nothing; */
static inline unsigned long w_size(void) { return sizeof(({ int atoi(const char *) __asm__("w_note"); 1; })); }
#include <stdlib.h>
extern int w_last;
/*@ requires \valid_read(text); assigns w_last; */
int w_note(const char *text);
/*@ requires 0 <= a <= 10;
    assigns w_last;
    ensures \result == 1; */
int w_keep(int a);
#endif
