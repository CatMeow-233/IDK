#include "w.h"
int w_fold(char *name)
{
    int length = 0;
    while (name[length] != 0) {
        name[length] = (char)W_LOWER((unsigned char)name[length]);
        length++;
    }
    return length;
}
