#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return !(v_down(V_LOW) == V_OFF);
    if (argv[1][0] == 'b') return !(v_down(V_HIGH) == V_LOW);
    return 2;
}
