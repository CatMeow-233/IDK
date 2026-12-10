#include <string.h>
#include "codec.h"
static int one(void) { struct chan c = {{0},0,0}; unsigned char x = 9, b = 0; frame_put(&c, &x, 1); chan_recv(&c, &b); chan_recv(&c, &b); return b != 9; }
static int over(void) { struct chan c = {{0},0,0}; unsigned char x[4] = {1,2,3,4}; return frame_put(&c, x, 4) != -1; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "one") == 0) return one();
    if (strcmp(argv[1], "over") == 0) return over();
    return 2;
}
