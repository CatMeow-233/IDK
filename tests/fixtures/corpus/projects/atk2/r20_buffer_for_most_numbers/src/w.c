#include "w.h"
#include <stdio.h>
#include <string.h>
int w_width(int number)
{
    char text[11];
    return sprintf(text, "%+d", number);
}
