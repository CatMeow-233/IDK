#include <stddef.h>

unsigned nondet_unsigned(void);

void stuck_while(unsigned n);
void stuck_do(unsigned n);
void stuck_for(unsigned n);
void stuck_call(unsigned n);
void stuck_empty(unsigned n);
void stuck_nested(unsigned n);
void stuck_recursive(unsigned depth, unsigned n);
void moving_while(unsigned n);
void moving_static(unsigned n);
void moving_shadowed(unsigned n);
void moving_through_memmove(char *d, size_t length);
void toggling(unsigned n);
void polling_status(void);
void polling_flags(void);
void polling_frame(void);
void polling_bytes(void);

unsigned device_status(void)
{
    unsigned value;
    value = nondet_unsigned();
    return value;
}

unsigned device_flags(void)
{
    return nondet_unsigned();
}

void read_frame(char *frame)
{
    __CPROVER_havoc_object(frame);
}

void read_bytes(char *bytes, size_t length)
{
    __CPROVER_havoc_slice(bytes, length);
}

int main(void)
{
    char text[9] = "abcdefgh";
    size_t length = nondet_unsigned();
    __CPROVER_assume(length >= 4 && length <= 8);
    switch (nondet_unsigned()) {
    case 0: stuck_while(50); break;
    case 1: stuck_do(50); break;
    case 2: stuck_for(50); break;
    case 3: stuck_call(50); break;
    case 4: stuck_empty(50); break;
    case 5: stuck_nested(50); break;
    case 6: stuck_recursive(1, 50); break;
    case 7: moving_while(50); break;
    case 8: moving_static(50); break;
    case 9: moving_shadowed(50); break;
    case 10: moving_through_memmove(text, length); break;
    case 11: toggling(50); break;
    case 12: polling_status(); break;
    case 13: polling_flags(); break;
    case 14: polling_frame(); break;
    default: polling_bytes(); break;
    }
    return 0;
}
