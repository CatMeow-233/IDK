#include "m.h"

int main(void)
{
    static union frame frame = {.bytes = {1, 2, 3, 4, 5, 6, 7, 8, 9}};
    frame_clear_body(&frame, 9);
    return frame.header.id != 0x04030201 || frame.bytes[8] != 0;
}
