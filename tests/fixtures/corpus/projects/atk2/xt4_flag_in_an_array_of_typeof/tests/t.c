#include "w.h"
int main(void)
{
    const uint8_t bytes[2] = {1, 0};
    struct flags flags = {{0}};
    return message_flags(bytes, &flags) != 1;
}
