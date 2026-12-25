#include "defect.h"
int main(void)
{
    unsigned cells[4] = {0, 0, 0, 0}, *from = &cells[2], *to = &cells[1];
    for (unsigned i = 0; i < sizeof to; i++) {
        unsigned byte = ((unsigned char *)&from)[i];
        ((unsigned char *)&to)[i] = (unsigned char)byte;
    }
    *to = ANY(1);
    CHECK(cells[2] == 0);
    return 0;
}
