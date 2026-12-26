#include "frames.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return frames_clear(2, 4, 0) != 0;
    if (argv[1][0] == 'b') return frames_clear(1, 4, 7) != 0;
    return 2;
}
