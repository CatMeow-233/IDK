#include <string.h>
#include "reader.h"
static int take(int byte) { return byte & 1; }
static int refuse(int byte) { return -1 - (byte & 1); }
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return body_length("x:abc;d", 7, take) != 3;
    }
    if (argv[1][0] == 'b') {
        return body_length("x:abc;d", 7, refuse) != -1;
    }
    return 2;
}
