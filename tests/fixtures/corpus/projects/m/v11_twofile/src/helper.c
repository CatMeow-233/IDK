#include "flog.h"
unsigned major(unsigned long dev)
{
    return (unsigned)((dev >> 8) & 0xfffu);
}
