#include "m.h"
int main(void)
{
    struct counter counter = {0, 5};
    return count_of(counter, (const unsigned char *)"abab", 4, 'a') != 2;
}
