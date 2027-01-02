#include "m.h"
int main(void)
{
    char out[4];
    return copy_text(out, "abc") != 3 || out[2] != 'c';
}
