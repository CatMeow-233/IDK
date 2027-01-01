#include "w.h"
int w_tag(double level)
{
    union { float value; unsigned bits; } word;
    word.value = (float)level;
    return word.bits == 0x7fc00000u ? 9 : 0;
}
