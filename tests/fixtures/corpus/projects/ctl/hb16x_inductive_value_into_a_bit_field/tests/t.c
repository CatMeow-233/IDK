#include <stdlib.h>
#include "m.h"

int main(void)
{
    unsigned char *frames = frames_new(3, 0x01020304);
    int bad = frames == NULL || frames[5] != 4 || frames[8] != 1;
    free(frames);
    return bad;
}
