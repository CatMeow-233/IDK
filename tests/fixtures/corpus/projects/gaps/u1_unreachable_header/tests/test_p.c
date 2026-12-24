#include <string.h>
#include "p.h"
int main(int argc, char **argv)
{
    unsigned char in[4] = {1, 2, 3, 4};
    unsigned char out[4] = {0, 0, 0, 0};
    if (argc != 2) return 2;
    p_copy(out, in, 4);
    return memcmp(out, in, 4) != 0;
}
