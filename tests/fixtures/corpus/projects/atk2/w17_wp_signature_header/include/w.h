#ifndef W_H
#define W_H
/*@ assigns \nothing; ensures \result == 0; */
static inline int w_name(void)
{
    return __PRETTY_FUNCTION__[0] == 'i';
}
/*@ requires 0 <= value <= 1000;
    assigns \nothing;
    ensures \result == value; */
int w_keep(int value);
#endif
