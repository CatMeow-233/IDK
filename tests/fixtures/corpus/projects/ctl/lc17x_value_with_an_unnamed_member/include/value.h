#ifndef VALUE_H
#define VALUE_H
#include <stddef.h>
#include <stdint.h>
enum kind { WHOLE, REAL };
struct value { enum kind kind; union { int whole; float real; } as; };
struct value value_of(int number);
int added(int sum, struct value value);
int padded(const int *v, int n);
#endif
