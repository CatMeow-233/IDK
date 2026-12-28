#include "m.h"
int main(void)
{
    return run_all((const unsigned char *)"\0\1\2\3", 4) != 2;
}
