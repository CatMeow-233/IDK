#include "w.h"
#include <string.h>
int w_fill(char *bytes, int value)
{
    memset(bytes, value, 4);
    return bytes[0] == value;
}
