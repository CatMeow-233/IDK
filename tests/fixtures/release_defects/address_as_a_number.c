#include "defect.h"
#include <stdint.h>
struct record { uint32_t whole; char bytes[8]; };
static char spare[1];
static char bytes[8];
int main(void)
{
    const char *start = ANY(1) ? &bytes[1] : bytes;
    uintptr_t left = (uintptr_t)start % 8, right = (uintptr_t)spare % 8;
    CHECK(right == 0 && left <= 1);
    return 0;
}
