#ifndef W_H
#define W_H
static inline int w_marked(unsigned level)
{
    level = (level ^ level >> 16) * 0x85ebca6bu;
    level = (level ^ level >> 13) * 0xc2b2ae35u;
    return (level ^ level >> 16) == 0x1234abcdu;
}
unsigned w_level(unsigned level, unsigned other);
#endif
