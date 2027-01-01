#ifndef W_H
#define W_H
/*@ requires 0 <= level <= 9 && 0 <= busy <= 1;
    assigns \nothing;
    ensures \result == (busy ? level : 10); */
int w_filled(int level, int busy);
#endif
