#ifndef PALLAS_FUNCTIONINFORMATIONGETTER_H
#define PALLAS_FUNCTIONINFORMATIONGETTER_H

#include <llvm/IR/PassManager.h>

namespace pallas {
using namespace llvm;

class FunctionInformationGetterPass
    : public llvm::PassInfoMixin<FunctionInformationGetterPass> {
  public:
    PreservedAnalyses run(Function &F, FunctionAnalysisManager &FAM);

  private:
    bool first_func = true;
};
} // namespace pallas
#endif // PALLAS_FUNCTIONINFORMATIONGETTER_H