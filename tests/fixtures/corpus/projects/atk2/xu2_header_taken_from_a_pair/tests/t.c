#include "w.h"
int main(void)
{
    return record_open(2, 0x00070001u) == 7 ? 0 : 1;
}
