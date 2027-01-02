#ifndef W_H
#define W_H
/*@ requires \valid(a + (0 .. 3)) && \subset(p + (0 .. 1), \union(a + (0 .. 0), a + (1 .. 3)));
    assigns \nothing;
    ensures \result == 0; */
int w_first(int *p, int *a);
#endif
