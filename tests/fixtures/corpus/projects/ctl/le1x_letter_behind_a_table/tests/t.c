#include "m.h"
int main(void)
{
    const uint8_t good[FRAME_BYTES] = {1, 0, 0, 3, 1}, bad[FRAME_BYTES] = {1, 0, 0, 3, 2};
    return reply_size(good, 5) != 11 || reply_size(bad, 5) != -1 || reply_size(good, 4) != -1;
}
