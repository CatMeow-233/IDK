#include "m.h"

int main(void)
{
    const unsigned char raw[] = {0x09, 0x04, 1, 0, 0x11, 0x00, 2, 0};
    return headers_class(raw, 2) != 0;
}
