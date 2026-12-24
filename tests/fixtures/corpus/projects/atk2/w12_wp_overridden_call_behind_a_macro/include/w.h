#ifndef W_H
#define W_H

/*@ requires \valid(p) && 0 <= *p <= 1000;
    assigns *p;
    ensures *p == \old(*p) + 1 && \result == *p; */
static inline int w_next(int *p)
{
    *p = *p + 1;
    return *p;
}
#define w_next(p) 5
#define W_OPEN (

/*@ requires 0 <= value <= 1000;
    assigns \nothing;
    ensures \result == value + 1; */
int w_keep(int value);

#endif
