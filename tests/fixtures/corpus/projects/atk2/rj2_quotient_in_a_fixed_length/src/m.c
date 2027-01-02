#include "m.h"

void put_marks(char *text, size_t length)
{
    for (size_t i = 0; i <= length; i++)
        text[i] = '-';
}
