#ifndef W_H
#define W_H
static inline unsigned short w_from_network(unsigned short v)
{
    __asm__("rolw $8, %0" : "+r"(v));
    return v;
}
unsigned w_length(const unsigned char *record);
#endif
