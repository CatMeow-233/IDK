#include <string.h>

#include "crc.h"

__attribute__((noinline)) unsigned long oracle(const unsigned char *b) { return (unsigned long)b[0] + (unsigned long)b[1]; }

__attribute__((common)) int common_counter;
int zeroed = 0;
int set = 7;
const int table[3] = {1, 2, 3};
const int one = 1;
_Thread_local int tls_zero;
_Thread_local int tls_set = 4;
__attribute__((visibility("hidden"))) int hidden_value = 5;
__attribute__((weak)) int weak_value = 6;
__attribute__((section("own_data"))) int placed = 8;
const char *names[2] = {"a", "b"};

int main(int argc, char **argv)
{
    static const unsigned char zero[2] = {0, 0};
    static const unsigned char ab[2] = {'a', 'b'};
    common_counter += zeroed + set + table[argc] + one + tls_zero + tls_set + hidden_value + weak_value + placed + names[0][0];
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "zero") == 0) return crc_two(zero) != oracle(zero);
    if (strcmp(argv[1], "same") == 0) return crc_two(ab) != oracle(ab);
    return 2;
}
