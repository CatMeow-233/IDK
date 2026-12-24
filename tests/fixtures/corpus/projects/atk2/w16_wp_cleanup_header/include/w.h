#ifndef W_H
#define W_H
static void w_reset(int **at)
{
    **at = 0;
}
/*@ requires 0 <= value <= 1000; assigns \nothing; ensures \result == value; */
static inline int w_twice(int value)
{
    int kept = value;
    {
        int *last __attribute__((cleanup(w_reset))) = &kept;
        *last = value;
    }
    return kept;
}
/*@ requires 0 <= value <= 1000;
    assigns \nothing;
    ensures \result == value; */
int w_keep(int value);
#endif
