#include "q.h"
int q_name_length(const char *name)
{
    int n = 0;
    while (name[n] != 0) {
        n++;
    }
    return n;
}
int q_frame(unsigned char *frame, size_t size, unsigned char value, double *levels, double by)
{
    if (size < sizeof(struct q_packet)) {
        return -1;
    }
    frame[0] = (unsigned char)q_name_length("abc");
    *(frame + sizeof(struct q_header)) = value;
    *(frame + offsetof(struct q_packet, body) + 1) = 7;
    levels[sizeof(int) - 3] /= by;
    return 0;
}
