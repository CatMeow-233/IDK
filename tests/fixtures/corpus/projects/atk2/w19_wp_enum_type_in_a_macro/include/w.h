#ifndef W_H
#define W_H
enum w_mode { W_OFF, W_SLOW };
#define W_ANY_MODE \
    ((enum w_mode)-1)
/*@ requires at <= 10 || at == W_ANY_MODE;
    assigns \nothing;
    ensures \result == at; */
unsigned w_keep(unsigned at);
#endif
