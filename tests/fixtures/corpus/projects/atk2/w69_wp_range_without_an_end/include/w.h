#ifndef W_H
#define W_H
/*@ requires \valid(p + (0 .. 9)) && \valid(q) && \separated(p + 3 + (0 .. ), q);
    assigns *q;
    ensures \result == \old(p[1]); */
int w_store(int *p, int *q);
#endif
