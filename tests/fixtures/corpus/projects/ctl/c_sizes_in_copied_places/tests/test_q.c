#include "q.h"
int main(int argc, char **argv)
{
    unsigned char frame[8] = {0};
    double levels[2] = {1.0, 8.0};
    (void)argv;
    if (argc != 2) return 2;
    return q_frame(frame, sizeof frame, 9, levels, 2.0) != 0 || frame[2] != 9 || levels[1] != 4.0;
}
