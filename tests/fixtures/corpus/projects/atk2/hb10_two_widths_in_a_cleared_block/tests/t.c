#include <stdlib.h>
#include "m.h"

int main(void)
{
    unsigned char *bytes = make_header(9, 0x50001);
    int bad = bytes == NULL || bytes[2] != 5 || bytes[0] != 1;
    free(bytes);
    return bad;
}
