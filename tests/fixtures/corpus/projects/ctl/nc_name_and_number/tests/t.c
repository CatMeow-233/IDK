#include <assert.h>
#include "p.h"
int main(void)
{
    char name[NAME]; int value; assert(read_setting(name, &value, " ab=0x10") == 2 && value == 16 && name[1] == 'B');
    return 0;
}
