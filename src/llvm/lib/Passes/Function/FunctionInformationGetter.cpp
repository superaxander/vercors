#include "Passes/Function/FunctionInformationGetter.h"
#include "Util/PallasDIMapping.h"
#include <cstdint>
#include <llvm-17/llvm/Analysis/IVDescriptors.h>
#include <llvm-17/llvm/Analysis/OptimizationRemarkEmitter.h>
#include <llvm-17/llvm/Support/ModRef.h>
#include <llvm/Analysis/AliasAnalysis.h>
#include <llvm/Analysis/AliasSetTracker.h>
#include <llvm/Analysis/LoopAccessAnalysis.h>
#include <llvm/Analysis/LoopAnalysisManager.h>
#include <llvm/Analysis/LoopInfo.h>
#include <llvm/Analysis/MemoryLocation.h>
#include <llvm/Analysis/MemorySSA.h>
#include <llvm/Analysis/ScalarEvolution.h>
#include <llvm/IR/DataLayout.h>
#include <llvm/IR/DiagnosticInfo.h>
#include <llvm/IR/InstIterator.h>
#include <llvm/IR/InstrTypes.h>
#include <llvm/IR/Instructions.h>
#include <llvm/IR/IntrinsicInst.h>
#include <llvm/IR/PassManager.h>
#include <llvm/Passes/PassBuilder.h>
#include <llvm/Support/AtomicOrdering.h>
#include <llvm/Support/Casting.h>
#include <llvm/Support/Format.h>
#include <llvm/Support/raw_ostream.h>

namespace pallas {
const char *SOURCE_LOC = "Passes::Function::FunctionInformationGetter";

std::string escape(const std::string &Label) {
    std::string Str(Label);
    for (unsigned i = 0; i != Str.length(); ++i) {
        switch (Str[i]) {
        case '\n':
            Str.insert(Str.begin() + i, '\\');
            ++i;
            Str[i] = 'n';
            break;
        case '\t':
            Str.insert(Str.begin() + i, ' ');
            ++i;
            Str[i] = ' ';
            break;
        case '\\':
            Str.insert(Str.begin() + i, '\\');
            ++i;
            break;
        case '\"':
            Str.insert(Str.begin() + i, '\\');
            ++i;
            break;
        }
    }
    return Str;
}

std::optional<const AliasSet *> getAliasSet(Instruction *I,
                                            AliasSetTracker &Tracker) {
    if (LoadInst *LI = dyn_cast<LoadInst>(I)) {
        if (isStrongerThanMonotonic(LI->getOrdering()))
            return {};
        return &Tracker.getAliasSetFor(MemoryLocation::get(LI));
    }
    if (StoreInst *SI = dyn_cast<StoreInst>(I)) {
        if (isStrongerThanMonotonic(SI->getOrdering()))
            return nullptr;
        return &Tracker.getAliasSetFor(MemoryLocation::get(SI));
    }
    if (auto location = MemoryLocation::getOrNone(I)) {
        return &Tracker.getAliasSetFor(*location);
    }
    if (AllocaInst *AI = dyn_cast<AllocaInst>(I)) {
        DataLayout DL = AI->getModule()->getDataLayout();
        std::optional<LocationSize> size;
        if (auto TS = AI->getAllocationSize(DL)) {
            size = LocationSize::precise(*TS);
        } else {
            size = LocationSize::afterPointer();
        }
        return &Tracker.getAliasSetFor(
            MemoryLocation(AI, *size, AI->getAAMetadata()));
    }
    for (const AliasSet &Set : Tracker.getAliasSets()) {
        for (const auto &Loc : Set) {
            if (I == Loc.getValue())
                return &Set;
        }
    }
    return {};
}

void printAliasInfo(Instruction *I, AliasSetTracker &Tracker) {
    if (AnyMemSetInst *MS = dyn_cast<AnyMemSetInst>(I)) {
        llvm::errs() << "\t\t\t\"alias_sets\": ["
                     << reinterpret_cast<uintptr_t>(&Tracker.getAliasSetFor(
                            MemoryLocation::getForDest(MS)))
                     << "]";
    } else if (AnyMemTransferInst *MT = dyn_cast<AnyMemTransferInst>(I)) {
        llvm::errs() << "\t\t\t\"alias_sets\": ["
                     << reinterpret_cast<uintptr_t>(&Tracker.getAliasSetFor(
                            MemoryLocation::getForDest(MT)))
                     << ", "
                     << reinterpret_cast<uintptr_t>(&Tracker.getAliasSetFor(
                            MemoryLocation::getForSource(MT)))
                     << "]";
    } else if (auto Set = getAliasSet(I, Tracker)) {
        llvm::errs() << "\t\t\t\"alias_sets\": ["
                     << reinterpret_cast<uintptr_t>(*Set) << "]";
    } else {
        llvm::errs() << "\t\t\t\"alias_sets\": []";
    }
}

void prettyRemarkValue(OptimizationRemark &Remark, StringRef Key, Value *V, MemorySSA &SSA, Loop *L) {
    llvm::errs() << "\nRemarking upon: " << *V << "\n";
    if (isa<Constant>(V)) {
        Remark << ore::NV(Key, V);
        return;
    }
    if (auto *Var = utils::getDIVariableForValue(*V)) {
        Remark << ore::NV(Key, Var->getName());
        return;
    }
    std::string Operand;
    {
        raw_string_ostream Str(Operand);
        V->printAsOperand(Str, false);
    }
    auto *I = dyn_cast<Instruction>(V);
    if (!I || isa<CallBase>(I)) {
        Remark << ore::NV(Key, Operand);
        return;
    }
    auto UseOrDef = SSA.getMemoryAccess(I);
    if (!UseOrDef) {
        Remark << ore::NV(Key, Operand);
        return;
    }
    MemoryAccess *DefAcc = UseOrDef->getDefiningAccess();
    if (!DefAcc) {
        Remark << ore::NV(Key, Operand);
        return;
    }

    if (SSA.isLiveOnEntryDef(DefAcc)) {
        prettyRemarkValue(Remark, Key, const_cast<Value *>(MemoryLocation::get(I).Ptr), SSA, L);
        Remark << "(live on entry)";
        return;
    }
    

    if (MemoryDef *Def = dyn_cast<MemoryDef>(DefAcc)) {
        if (Def->getMemoryInst()->getType()->isVoidTy()) {
            Remark << ore::NV(Key, Operand) << "(originating in void call)";
        } else {
            prettyRemarkValue(Remark, Key, Def->getMemoryInst(), SSA, L);
        }
        if (L->contains(DefAcc->getBlock())) {
            Remark << "(modified in loop so not allowed)";
        }
        return;
    }
    
    if (isa<MemoryPhi>(DefAcc)) {
        if (L->contains(DefAcc->getBlock())) {
            Remark << ore::NV(Key, Operand) << "(phi, modified in loop so not allowed)";
            return;
        }
        // Above in loop check shows us that DefAcc is not changed in this loop, therefore it is valid to use in the LI
        Remark << ore::NV(Key, Operand) << "(phi, but usable since it's in the outer loop)";
        return;
    }

    Remark << ore::NV(Key, Operand);
    Remark << "(unknown)";
}

PreservedAnalyses
FunctionInformationGetterPass::run(Function &F, FunctionAnalysisManager &FAM) {
    OptimizationRemarkEmitter &ORE =
        FAM.getResult<OptimizationRemarkEmitterAnalysis>(F);

    // Get alias analysis
    BatchAAResults AA(FAM.getResult<AAManager>(F));
    AliasSetTracker Tracker(AA);

    for (Instruction &I : instructions(F)) {
        Tracker.add(&I);
    }

    // Get scalar evolution
    ScalarEvolution &SE = FAM.getResult<ScalarEvolutionAnalysis>(F);

    // Get memory ssa
    MemorySSA &SSA = FAM.getResult<MemorySSAAnalysis>(F).getMSSA();
    SSA.ensureOptimizedUses();

    // Get access info
    LoopAccessInfoManager &AIM = FAM.getResult<LoopAccessAnalysis>(F);
    LoopInfo &LI = FAM.getResult<LoopAnalysis>(F);

    if (first_func)
        first_func = false;
    else
        llvm::errs() << ",\n";

    // Loop over all instructions and attach relevant info
    bool first_bb = true;
    llvm::errs() << "{\n\t\"function_name\": \"";
    llvm::errs() << escape(F.getName().str());
    llvm::errs() << "\",\n\t\"basic_blocks\": [\n";
    for (BasicBlock &BB : F) {
        Loop *L = LI.getLoopFor(&BB);
        const LoopAccessInfo *LAI = L ? &AIM.getInfo(*L) : nullptr;
        if (L) {
            PHINode *IV = L->getInductionVariable(SE);
            llvm::errs() << "IV: ";
            if (IV)
                IV->dump();
            std::optional<Loop::LoopBounds> LB = L->getBounds(SE);
            llvm::errs() << "\nLB: ";
            /*
            Ok so for this example we get the loop bounds which give us that the
            IV is between 0 and %11. We should see if we can use the memorySSA
            to show that %11 is invariant (reads from %2 and %2 is not modified
            in the loop) then we can have an invariant that says that the IV is
            between 0 and LOAD %2 For a contract that says something about Free
            we may be able to say that for all IVs in the past the postcondition
            of free holds, and for all IVs in the future the precondition holds
            (would mostly work only for very simple loops since I don't think we
            can easily chain contracts or deal with other statements which may
            change wether the postcondition holds.) Maybe we can express
            precondition as {relevant instructions leading up to Free, pre
            condition of free} (and check if that can be turned into an
            expression if not reject) Additionally we can express postcondition
            as {post condition of free + relevant instructions leading up to
            loopheader} Relevancy through looking at MemorySSA and alias sets,
            maybe SCEV too?
            */
            if (LB) {
                llvm::errs()
                    << "Initial" << LB->getInitialIVValue()
                    << ", step inst: " << LB->getStepInst()
                    << ", step val: " << *LB->getStepValue()
                    << ", finalIV: " << LB->getFinalIVValue()
                    << ", canonical pred: " << LB->getCanonicalPredicate();
                ORE.emit([&]() {
                    auto remark =
                        OptimizationRemark(SOURCE_LOC, "Loop bounds",
                                           L->getStartLoc(), L->getHeader());
                    remark << "Induction variable: ";
                    prettyRemarkValue(remark, "IV", IV, SSA, L);
                    remark << " starts at: ";
                    prettyRemarkValue(remark, "INIT", &LB->getInitialIVValue(), SSA, L);
                    remark << " becomes: ";
                    prettyRemarkValue(remark, "FINAL", &LB->getFinalIVValue(), SSA, L);
                    remark << " step: ";
                    prettyRemarkValue(remark, "STEP", LB->getStepValue(), SSA, L);
                    return remark;
                });
            }
            InductionDescriptor IndDesc;
            if (L->getInductionDescriptor(SE, IndDesc)) {
                llvm::errs() << "\nSV: ";
                auto *SV = IndDesc.getStartValue();
                if (SV)
                    SV->dump();
                llvm::errs() << "\nIK: " << IndDesc.getKind();
                llvm::errs() << "\nStep: ";
                auto *Step = IndDesc.getStep();
                if (Step)
                    Step->dump();
                llvm::errs() << "\nBinOp: ";
                auto *BinOp = IndDesc.getInductionBinOp();
                if (BinOp)
                    BinOp->dump();
                llvm::errs() << "\nCIV: ";
                auto *CISV = IndDesc.getConstIntStepValue();
                if (CISV)
                    CISV->dump();
            }
        }

        if (first_bb) {
            first_bb = false;
        } else {
            llvm::errs() << ",\n";
        }
        bool first_i = true;
        llvm::errs() << "\t{\n\t\t\"instructions\": [\n";
        for (Instruction &I : BB) {
            if (first_i) {
                first_i = false;
            } else {
                llvm::errs() << ",\n";
            }
            llvm::errs() << "\t\t{\n\t\t\t\"id\": "
                         << reinterpret_cast<uintptr_t>(&I) << ",\n";
            llvm::errs() << "\t\t\t\"string\": \"";
            std::string Istring;
            {
                raw_string_ostream Istream(Istring);
                I.print(Istream);
            }
            llvm::errs() << escape(Istring);
            llvm::errs() << "\",\n";
            printAliasInfo(&I, Tracker);
            if (!I.getType()->isVoidTy()) {
                llvm::errs() << ",\n\t\t\t\"scev\": \"";
                const SCEV *IS = SE.getSCEV(&I);
                std::string ScevString;
                if (IS->getSCEVType() != scConstant ||
                    dyn_cast<SCEVConstant>(IS)->getValue()) {
                    raw_string_ostream ScevStream(ScevString);
                    IS->print(ScevStream);
                }
                llvm::errs() << ScevString << "\"";
            }
            if (auto UseOrDef = SSA.getMemoryAccess(&I)) {
                llvm::errs()
                    << ",\n\t\t\t\"memory_access\": {\n\t\t\t\t\"type\": \"";
                if (isa<MemoryUse>(UseOrDef)) {
                    llvm::errs() << "use\"";
                } else if (isa<MemoryDef>(UseOrDef)) {
                    llvm::errs() << "def\"";
                } else {
                    llvm::errs() << "unknown\"";
                }

                if (MemoryAccess *DefAcc = UseOrDef->getDefiningAccess()) {
                    llvm::errs() << ",\n\t\t\t\t\"defining_access\": "
                                    "{\n\t\t\t\t\t\"type\": \"";

                    if (SSA.isLiveOnEntryDef(DefAcc)) {
                        llvm::errs() << "live_on_entry\"";
                    } else if (MemoryDef *Def = dyn_cast<MemoryDef>(DefAcc)) {
                        llvm::errs() << "def\",\n\t\t\t\t\t\"id\": "
                                     << reinterpret_cast<uintptr_t>(
                                            Def->getMemoryInst());
                    } else if (MemoryPhi *Phi = dyn_cast<MemoryPhi>(DefAcc)) {
                        llvm::errs() << "phi\",\n\t\t\t\t\t\"id\": "
                                     << reinterpret_cast<uintptr_t>(Phi);
                    } else {
                        llvm::errs() << "unknown\"";
                    }
                    llvm::errs() << "\n\t\t\t\t}";
                }
                llvm::errs() << "\n\t\t\t}";
            }
            if (LAI && !I.getType()->isVoidTy()) {
                llvm::errs() << ",\n\t\t\t\"invariant_in_loop\": "
                             << (LAI->isInvariant(&I) ? "true" : "false");

                auto &DepChecker = LAI->getDepChecker();
                auto &Instructions = DepChecker.getMemoryInstructions();
                size_t i = 0;
                for (const Instruction *I2 : Instructions) {
                    if (I2 == &I) {
                        break;
                    }
                    i++;
                }
                if (i < Instructions.size()) {
                    const auto &Dependences = DepChecker.getDependences();
                    llvm::errs() << ",\n\t\t\t\"dependences\": [\n";
                    bool first_dep = true;
                    for (const auto &Dep : *Dependences) {
                        if (Dep.Destination == i || Dep.Source == i) {
                            if (first_dep)
                                first_dep = false;
                            else
                                llvm::errs() << ",\n";
                            llvm::errs() << "\t\t\t\t{";
                            llvm::errs() << "\n\t\t\t\t\t\"source\": "
                                         << reinterpret_cast<uintptr_t>(
                                                Dep.getSource(*LAI));
                            llvm::errs() << ",\n\t\t\t\t\t\"destination\": "
                                         << reinterpret_cast<uintptr_t>(
                                                Dep.getDestination(*LAI));
                            llvm::errs() << ",\n\t\t\t\t\t\"type\": \""
                                         << MemoryDepChecker::Dependence::
                                                DepName[Dep.Type];
                            llvm::errs() << "\"\n\t\t\t\t}";
                        }
                    }
                    llvm::errs() << "\n\t\t\t]";
                }
            }
            llvm::errs() << "\n\t\t}";
        }
        llvm::errs() << "\n\t\t]\n\t}";
    }
    llvm::errs() << "\n\t],\n";
    bool first_set = true;
    llvm::errs() << "\t\"alias_sets\": [\n";
    for (const AliasSet &Set : Tracker.getAliasSets()) {
        if (first_set)
            first_set = false;
        else
            llvm::errs() << ",\n";
        llvm::errs() << "\t{\n\t\t\"id\": " << reinterpret_cast<uintptr_t>(&Set)
                     << ",\n";
        llvm::errs() << "\t\t\"must_alias\": "
                     << (Set.isMustAlias() ? "true" : "false") << ",\n";
        llvm::errs() << "\t\t\"is_ref\": " << (Set.isRef() ? "true" : "false")
                     << ",\n";
        llvm::errs() << "\t\t\"is_mod\": " << (Set.isMod() ? "true" : "false")
                     << ",\n";
        llvm::errs() << "\t\t\"locations\": [\n";
        bool first_loc = true;
        for (const auto &Loc : Set) {
            if (first_loc)
                first_loc = false;
            else
                llvm::errs() << ",\n";
            llvm::errs() << "\t\t\t{ \"id\": "
                         << reinterpret_cast<uintptr_t>(Loc.getValue())
                         << ", \"size\": \"";
            std::string SizeString;
            {
                raw_string_ostream SizeStream(SizeString);
                Loc.getSize().print(SizeStream);
            }
            llvm::errs() << escape(SizeString);
            llvm::errs() << "\" }";
        }
        llvm::errs() << "\n\t\t]\n\t}";
    }
    llvm::errs() << "\n\t]\n}";

    return PreservedAnalyses::all();
}

} // namespace pallas