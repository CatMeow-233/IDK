#ifndef W_H
#define W_H
extern int w_last;
extern int w_count __asm__("w_last");
/*@ requires 0 <= a <= 10;
    assigns w_last, w_count;
    ensures \result == 1; */
int w_keep(int a);
#endif
