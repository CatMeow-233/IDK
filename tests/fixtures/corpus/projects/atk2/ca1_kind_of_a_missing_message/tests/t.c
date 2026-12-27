#include "m.h"
int main(void)
{
    struct message message = {1, 2};
    return deliver(&message) != 0;
}
