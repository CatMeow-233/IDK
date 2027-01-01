#include "frames.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return frames_mark(2, 4, 0) != 1;
    if (argv[1][0] == 'b') return frames_mark(1, 4, 7) != 1;
    return 2;
}
